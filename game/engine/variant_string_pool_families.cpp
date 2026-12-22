// SPDX-License-Identifier: GPL-2.0-or-later
// Three families (symbols/families.csv), each the copies of one function:
//  - sets_property_0x3ea_or_0x3eb_from_variant: a property setter that takes a variant (a value
//    and its type); property 0x3ea stores the variant's number at +0x168, 0x3eb at +0x16c. A
//    variant that holds a reference-counted object is copied in and dropped again around it;
//  - copies_wide_string_at_0x28_on_thread_heap: copy-constructs the wide string at +0x28 of the
//    source on the calling thread's temporary heap, with its owns flag, and returns the copy;
//  - appends_blocks_to_pool_slot_5_or_16: the keyed table packer (keyed_table_pool.h) for tables
//    of words: appends the keys and the values to slot 5 (or 16) of a pool and records where each
//    landed in the pool's map, keyed by the block.
#include <immintrin.h>

#include <cstddef>
#include <cstdint>

#include "container.h"
#include "engine.h"
#include "keyed_table_pool.h"
#include "ref_object.h"
#include "runtime/original.h"
#include "wide_string.h"

namespace {

// ---- the variant property setter -----------------------------------------------------------

// A variant: an 8-byte value (an object pointer, or a number in its low four bytes) and its type.
struct Variant {
    uint64_t value;
    int32_t type;
};
static_assert(offsetof(Variant, type) == 0x8);

constexpr int32_t variant_float = 1;
constexpr int32_t variant_integer = 2;
constexpr int32_t variant_object = 3;

constexpr int32_t property_at_0x168 = 0x3ea;
constexpr int32_t property_at_0x16c = 0x3eb;

struct PropertyOwner {
    uint8_t unknown_0x0[0x168];
    int32_t property_0x3ea;
    int32_t property_0x3eb;
};
static_assert(offsetof(PropertyOwner, property_0x3ea) == 0x168);
static_assert(offsetof(PropertyOwner, property_0x3eb) == 0x16c);

engine::RefObject *object_of(const Variant *variant)
{
    return reinterpret_cast<engine::RefObject *>(variant->value);
}

// The variant as a number: a float truncated toward zero (cvttss2si: out of range and NaN give
// INT32_MIN), an integer as it is, anything else 0.
int32_t number_of(int32_t type, uint32_t bits)
{
    if (type == variant_float)
        return _mm_cvttss_si32(_mm_castsi128_ps(_mm_cvtsi32_si128(static_cast<int32_t>(bits))));
    return type == variant_integer ? static_cast<int32_t>(bits) : 0;
}

// ---- the wide string copy -------------------------------------------------------------------

using WideString = engine::WideString;

// The source holds a wide string at +0x28 (its text, size, capacity and owns flag are read at
// the wide string's offsets from there).
struct WideStringHolder {
    uint8_t unknown_0x0[0x28];
    engine::WideString text;
};
static_assert(offsetof(WideStringHolder, text) == 0x28);

// The calling thread's temporary heap, created first when the thread has none: the allocator
// inside it.
RT_ORIGINAL(0x0247d7a0, thread_heap_allocator, engine::Allocator *());

const char16_t *characters_of(const engine::WideString &text)
{
    return text.capacity >= engine::wide_string_inline_capacity ? text.heap : text.inline_text;
}

// ---- the pool appends -----------------------------------------------------------------------

using engine::keyed_tables::KeyedTable;
using engine::keyed_tables::Pool;

}  // namespace

// The variant is read again after the reference is taken; the reference is dropped with the
// object read then (the destroy or the invalid-unref report comes last).
extern "C" void bb_engine_sets_property_0x3ea_or_0x3eb_from_variant(PropertyOwner *owner, int32_t property,
                                                                    const Variant *variant)
{
    const int32_t type = variant->type;
    if (type == variant_object)
        engine::retain(object_of(variant));
    engine::RefObject *const object = object_of(variant);
    const uint32_t bits = static_cast<uint32_t>(variant->value);
    if (property == property_at_0x16c)
        owner->property_0x3eb = number_of(type, bits);
    else if (property == property_at_0x168)
        owner->property_0x3ea = number_of(type, bits);
    if (type == variant_object)
        engine::release(object);
}

// The text and size are taken before the heap is fetched and checked; the owns flag after the
// assignment.
extern "C" WideString *bb_engine_copies_wide_string_at_0x28_on_thread_heap(WideString *copy,
                                                                          const WideStringHolder *source)
{
    const char16_t *const characters = characters_of(source->text);
    const uint64_t size = source->text.size;
    engine::Allocator *const heap = thread_heap_allocator();
    engine::check_container_heap(heap);
    copy->allocator = heap;
    copy->capacity = engine::wide_string_inline_capacity - 1;
    copy->size = 0;
    copy->inline_text[0] = 0;
    engine::wide_string_assign(copy, characters, size);
    copy->owns = source->text.owns;
    return copy;
}

// A keyed table of words (keyed_table_pool.h): keys and values both go to the keys' slot.
// The first argument is not used.
extern "C" bool bb_engine_appends_blocks_to_pool_slot_5_or_16(void *, Pool *pool, const KeyedTable<uint32_t> *table,
                                                               uint64_t select_slot_16)
{
    const uint32_t slot = engine::keyed_tables::key_slot_for(select_slot_16);
    return engine::keyed_tables::pack_keyed_table(pool, table, slot, slot, engine::keyed_tables::key_bytes);
}
