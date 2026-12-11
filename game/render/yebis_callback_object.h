// SPDX-License-Identifier: GPL-2.0-or-later
// Minimum callback views; the original class identities and full sizes are unknown.
#pragma once

#include <cstddef>
#include <cstdint>

namespace yebis {

struct CallbackObject;

// These observed methods update the DWORD reference count and return that count.
struct CallbackObjectVtablePrefix {
    uint32_t (*add_reference)(CallbackObject *);
    uint32_t (*release_reference)(CallbackObject *);
};
static_assert(offsetof(CallbackObjectVtablePrefix, release_reference) == 0x08);

struct CallbackObject {
    const CallbackObjectVtablePrefix *vtable;
    uint32_t reference_count;
};
static_assert(offsetof(CallbackObject, vtable) == 0);
static_assert(offsetof(CallbackObject, reference_count) == 0x08);

struct ObjectProducer;

struct ObjectProducerVtablePrefix {
    void *unknown_slots[12];
    uint32_t (*read_object)(ObjectProducer *, CallbackObject **);
};
static_assert(offsetof(ObjectProducerVtablePrefix, read_object) == 0x60);

struct ObjectProducer {
    const ObjectProducerVtablePrefix *vtable;
};
static_assert(offsetof(ObjectProducer, vtable) == 0);

}  // namespace yebis
