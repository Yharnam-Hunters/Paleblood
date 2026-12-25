// SPDX-License-Identifier: GPL-2.0-or-later
// Fixed-layout leaf families (symbols/families.csv): every member of each is the same bytes.
//
// Arrays held at a fixed offset: the *_of_entry_at_signed_index_in_0x18_byte_array_at_* families
// read or store one field of entry i of an array of 0x18-byte entries; the address_of_entry_*
// families give the address of entry i (0x30, 0x18, 0x28 or 0x10 bytes each); the
// *_at_signed_index_in_array_at_* and *_at_unsigned_index_in_array_at_* families read or store
// element i of an array of words, dwords or qwords. A signed index is the 32-bit argument
// sign-extended, an unsigned one zero-extended; the upper half of the register never counts.
//
// copies_two_dwords_from_second_to_first copies two dwords, one at a time.
//
// The structs below are only what each family touches; the names come from how the values are
// used here, and what the arrays hold is not traced.
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace {

template <std::size_t ArrayAt, typename Element>
struct ArrayHolder {
    uint8_t unknown_0x0[ArrayAt];
    Element *entries;
};

// An array at the very start of its holder has no padding before it.
template <typename Element>
struct ArrayHolder<0, Element> {
    Element *entries;
};

struct QwordTriple {
    uint64_t first;
    uint64_t second;
    uint64_t third;
};
static_assert(sizeof(QwordTriple) == 0x18);

struct QwordPairAndDwords {
    uint64_t first;
    uint64_t second;
    uint32_t third;
    uint32_t fourth;
};
static_assert(sizeof(QwordPairAndDwords) == 0x18);
static_assert(offsetof(QwordPairAndDwords, third) == 0x10);

template <std::size_t Bytes>
struct OpaqueEntry {
    uint8_t unknown_0x0[Bytes];
};

constexpr std::size_t at_0x0 = 0x0;
constexpr std::size_t at_0x8 = 0x8;
constexpr std::size_t at_0x10 = 0x10;
constexpr std::size_t at_0x18 = 0x18;
constexpr std::size_t at_0x20 = 0x20;
constexpr std::size_t at_0x40 = 0x40;
constexpr std::size_t entry_bytes_0x10 = 0x10;
constexpr std::size_t entry_bytes_0x18 = 0x18;
constexpr std::size_t entry_bytes_0x28 = 0x28;
constexpr std::size_t entry_bytes_0x30 = 0x30;

using TriplesAt0 = ArrayHolder<at_0x0, QwordTriple>;
using TriplesAt0x10 = ArrayHolder<at_0x10, QwordTriple>;
using DwordEntriesAt0 = ArrayHolder<at_0x0, QwordPairAndDwords>;
static_assert(offsetof(TriplesAt0x10, entries) == 0x10);

using Entry0x10 = OpaqueEntry<entry_bytes_0x10>;
using Entry0x18 = OpaqueEntry<entry_bytes_0x18>;
using Entry0x28 = OpaqueEntry<entry_bytes_0x28>;
using Entry0x30 = OpaqueEntry<entry_bytes_0x30>;

struct TwoDwords {
    uint32_t first;
    uint32_t second;
};

} // namespace

extern "C" uint64_t bb_leaf_qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0(const TriplesAt0 *holder,
                                                                                          int32_t index)
{
    return holder->entries[index].third;
}

extern "C" uint64_t bb_leaf_qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0(const TriplesAt0 *holder,
                                                                                        int32_t index)
{
    return holder->entries[index].second;
}

extern "C" void bb_leaf_stores_qword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0(TriplesAt0 *holder,
                                                                                             int32_t index,
                                                                                             uint64_t value)
{
    holder->entries[index].third = value;
}

extern "C" uint32_t bb_leaf_dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0(
    const DwordEntriesAt0 *holder, int32_t index)
{
    return holder->entries[index].third;
}

extern "C" void bb_leaf_stores_dword_at_0x10_of_entry_at_signed_index_in_0x18_byte_array_at_0(DwordEntriesAt0 *holder,
                                                                                             int32_t index,
                                                                                             uint32_t value)
{
    holder->entries[index].third = value;
}

extern "C" uint64_t bb_leaf_qword_at_8_of_entry_at_signed_index_in_0x18_byte_array_at_0x10(const TriplesAt0x10 *holder,
                                                                                           int32_t index)
{
    return holder->entries[index].second;
}

extern "C" uint64_t bb_leaf_qword_at_0_of_entry_at_signed_index_in_0x18_byte_array_at_0x10(const TriplesAt0x10 *holder,
                                                                                           int32_t index)
{
    return holder->entries[index].first;
}

extern "C" Entry0x30 *bb_leaf_address_of_entry_at_signed_index_in_0x30_byte_array_at_0(
    const ArrayHolder<at_0x0, Entry0x30> *holder, int32_t index)
{
    return &holder->entries[index];
}

extern "C" Entry0x18 *bb_leaf_address_of_entry_at_signed_index_in_0x18_byte_array_at_0(
    const ArrayHolder<at_0x0, Entry0x18> *holder, int32_t index)
{
    return &holder->entries[index];
}

extern "C" Entry0x28 *bb_leaf_address_of_entry_at_signed_index_in_0x28_byte_array_at_8(
    const ArrayHolder<at_0x8, Entry0x28> *holder, int32_t index)
{
    return &holder->entries[index];
}

extern "C" void bb_leaf_stores_word_at_signed_index_in_array_at_0x10(ArrayHolder<at_0x10, uint16_t> *holder,
                                                                    int32_t index, uint16_t value)
{
    holder->entries[index] = value;
}

extern "C" void bb_leaf_stores_dword_at_signed_index_in_array_at_0x10(ArrayHolder<at_0x10, uint32_t> *holder,
                                                                     int32_t index, uint32_t value)
{
    holder->entries[index] = value;
}

extern "C" uint64_t bb_leaf_qword_at_signed_index_in_array_at_0x20(const ArrayHolder<at_0x20, uint64_t> *holder,
                                                                  int32_t index)
{
    return holder->entries[index];
}

extern "C" uint64_t bb_leaf_qword_at_signed_index_in_array_at_0x18(const ArrayHolder<at_0x18, uint64_t> *holder,
                                                                  int32_t index)
{
    return holder->entries[index];
}

extern "C" uint64_t bb_leaf_qword_at_unsigned_index_in_array_at_0x40(const ArrayHolder<at_0x40, uint64_t> *holder,
                                                                    uint32_t index)
{
    return holder->entries[index];
}

extern "C" uint64_t bb_leaf_qword_at_unsigned_index_in_array_at_0x18(const ArrayHolder<at_0x18, uint64_t> *holder,
                                                                    uint32_t index)
{
    return holder->entries[index];
}

extern "C" uint64_t bb_leaf_qword_at_unsigned_index_in_array_at_0x10(const ArrayHolder<at_0x10, uint64_t> *holder,
                                                                    uint32_t index)
{
    return holder->entries[index];
}

extern "C" Entry0x10 *bb_leaf_address_of_entry_at_unsigned_index_in_0x10_byte_array_at_8(
    const ArrayHolder<at_0x8, Entry0x10> *holder, uint32_t index)
{
    return &holder->entries[index];
}

// Each dword is copied as bytes, so the second is read after the first is stored, as the original
// does (the destination may overlap the source).
extern "C" void bb_leaf_copies_two_dwords_from_second_to_first(TwoDwords *destination, const TwoDwords *source)
{
    std::memcpy(&destination->first, &source->first, sizeof destination->first);
    std::memcpy(&destination->second, &source->second, sizeof destination->second);
}
