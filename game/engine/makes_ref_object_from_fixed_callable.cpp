// SPDX-License-Identifier: GPL-2.0-or-later
// The family makes_ref_object_from_fixed_callable (symbols/families.csv): a factory that returns a
// reference-counted object (ref_object.h) made by 0x01d5db60 from a fixed callable. It builds the
// callable on the stack (its implementation's vtable is the one global below, held in the
// callable's own space), passes it with mode 2, destroys the callable, then copies the result into
// the caller's slot (taking a reference) and drops the temporary's. What the object is, and what
// the callable does, are not traced here; all eight copies are the same code.
#include <cstddef>
#include <cstdint>

#include "ref_object.h"
#include "runtime/original.h"

namespace {

// MSVC's std::function: the implementation lives in the callable's own space when it fits,
// otherwise on the heap; `implementation` points at whichever holds it.
constexpr size_t callable_space_size = 0x20;
struct CallableImplementation;
struct CallableImplementationVtable {
    uint8_t unknown_0x00[0x20];
    void (*delete_this)(CallableImplementation *implementation, bool deallocate);
};
struct CallableImplementation {
    const CallableImplementationVtable *vtable;
};
struct Callable {
    union {
        uint8_t space[callable_space_size];
        CallableImplementation inline_implementation;
    };
    CallableImplementation *implementation;
};
static_assert(offsetof(Callable, implementation) == 0x20);

// The fixed callable's implementation vtable (its slots are filled in when the executable loads).
RT_GLOBAL(0x05745d50, fixed_callable_vtable, const CallableImplementationVtable);
// Makes the object from a callable (not analyzed further; the factory passes mode 2).
RT_ORIGINAL(0x01d5db60, make_from_callable, void(engine::RefObject **out, Callable *callable, int32_t mode));
constexpr int32_t make_mode = 2;

void destroy(Callable *callable)
{
    if (CallableImplementation *const implementation = callable->implementation) {
        const bool on_heap = static_cast<void *>(implementation) != static_cast<void *>(callable->space);
        implementation->vtable->delete_this(implementation, on_heap);
        callable->implementation = nullptr;
    }
}

}  // namespace

// The caller's slot for the result: one reference to the object, or null.
using RefSlot = engine::RefObject *;

extern "C" RefSlot *bb_engine_makes_ref_object_from_fixed_callable(RefSlot *out)
{
    Callable callable;
    callable.inline_implementation.vtable = fixed_callable_vtable.address();
    callable.implementation = &callable.inline_implementation;
    engine::RefObject *made;
    make_from_callable(&made, &callable, make_mode);
    destroy(&callable);
    *out = made;
    if (made) {
        engine::retain(made);
        engine::release(made);
    }
    return out;
}
