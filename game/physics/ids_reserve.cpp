// SPDX-License-Identifier: GPL-2.0-or-later
// Physics: a helper the physics instance constructor (instance_construct.cpp) calls.
//
// physics_ids_reserve_02bc1ca0 grows a vector of 32-bit ids (begin, end, capacity end and its
// heap) to a capacity: a new buffer from the heap (4-byte aligned), the ids copied over, the old
// buffer freed. A null buffer goes through the containers' failed-allocation report; outside a
// transaction the vector is then left on the null buffer with its old size. Used by many systems.
// The controller and body set constructors it is called beside are Havok code and stay original.
#include <cstddef>
#include <cstdint>

#include "../engine/allocator.h"
#include "../engine/engine.h"
#include "../engine/transaction.h"
#include "runtime/original.h"

namespace {

// The id vector: begin, end and capacity end of a buffer from its heap.
struct IdVector {
    void *unknown_0x00;
    uint32_t *begin;
    uint32_t *end;
    uint32_t *capacity_end;
    engine::Allocator *heap;
};
static_assert(offsetof(IdVector, begin) == 0x8 && offsetof(IdVector, capacity_end) == 0x18);
static_assert(offsetof(IdVector, heap) == 0x20 && sizeof(IdVector) == 0x28);
constexpr int id_size_shift = 2;
static_assert(sizeof(uint32_t) == 1u << id_size_shift);

}  // namespace

extern "C" void bb_physics_ids_reserve_02bc1ca0(IdVector *self, uint64_t capacity)
{
    auto *buffer = static_cast<uint32_t *>(self->heap->allocate(capacity * sizeof(uint32_t), alignof(uint32_t)));
    if (!buffer) engine::report_failed_allocation();
    uint32_t *const begin = self->begin;
    uint32_t *const end = self->end;
    // The ids are copy-constructed in place, each placement checking its own address: with a null
    // buffer the first id is skipped and the next goes to address 4 (the game faults there).
    uintptr_t to = reinterpret_cast<uintptr_t>(buffer);
    for (const uint32_t *from = begin; from != end; ++from, to += sizeof(uint32_t))
        if (to) *reinterpret_cast<uint32_t *>(to) = *from;
    // The byte distance shifted (arithmetically) down to ids.
    const int64_t size =
        static_cast<int64_t>(reinterpret_cast<uintptr_t>(end) - reinterpret_cast<uintptr_t>(begin)) >> id_size_shift;
    if (begin) self->heap->free(begin);
    // Address arithmetic, as the original: the buffer may be null here.
    const uintptr_t base = reinterpret_cast<uintptr_t>(buffer);
    self->capacity_end = reinterpret_cast<uint32_t *>(base + capacity * sizeof(uint32_t));
    self->end = reinterpret_cast<uint32_t *>(base + static_cast<uint64_t>(size) * sizeof(uint32_t));
    self->begin = buffer;
}
