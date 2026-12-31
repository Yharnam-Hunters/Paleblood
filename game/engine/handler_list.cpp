// SPDX-License-Identifier: GPL-2.0-or-later
// Engine: two walks over a vector of polymorphic handlers that an object keeps at +0xb8 (begin)
// and +0xc0 (end), called from code at 0x012573d0..0x01258214. What the object and its handlers
// are is not established: they are named after what the code does with them.
#include <cstddef>
#include <cstdint>

namespace {

struct Handler;
struct HandlerVtable {
    void *unknown_slots_0x00[4];
    void (*notify)(Handler *, void *first, void *second);   // +0x20
    void *unknown_slots_0x28[3];
    bool (*answers)(Handler *);                             // +0x40
};
static_assert(offsetof(HandlerVtable, notify) == 0x20 && offsetof(HandlerVtable, answers) == 0x40);

struct Handler {
    const HandlerVtable *vtable;
};

struct HandlerOwner {
    uint8_t unknown_0x00[0xb8];
    Handler **handlers_begin;
    Handler **handlers_end;
};
static_assert(offsetof(HandlerOwner, handlers_begin) == 0xb8 && offsetof(HandlerOwner, handlers_end) == 0xc0);

}  // namespace

// True as soon as one handler, in order, answers true from its slot +0x40 (the rest are not
// asked); false when none does or there are none. The end is read again after each call.
extern "C" bool bb_engine_handler_list_any_answers_025c4200(HandlerOwner *owner)
{
    for (Handler **at = owner->handlers_begin; at != owner->handlers_end; ++at) {
        if ((*at)->vtable->answers(*at))
            return true;
    }
    return false;
}

// Hands the two values to every handler's slot +0x20, the last handler first. The range is read
// once, before the first call.
extern "C" void bb_engine_handler_list_notify_in_reverse_025c41a0(HandlerOwner *owner, void *first, void *second)
{
    Handler **const begin = owner->handlers_begin;
    for (Handler **at = owner->handlers_end; at != begin;) {
        --at;
        (*at)->vtable->notify(*at, first, second);
    }
}
