// SPDX-License-Identifier: GPL-2.0-or-later
// Menu: the step object of the title flow. The constructor that registers the TitleFlowStep name
// (0x01de0520) fills a three-entry step table at 0x059791d0 (STEP_Init, STEP_Wait, STEP_Finish);
// title_flow_steps.cpp replaces all three. The step object is a different class from the title
// menu's (title_menu_step.h). What its members are is not established: they are named after
// their place.
#pragma once

#include <cstddef>
#include <cstdint>

#include "runtime/original.h"

namespace menu::title_flow {

// The object the step waits on. Slot +0x28 answers whether it is done; slot +0x40 takes a named
// request with an argument object and a number (0 here).
struct FlowObject;
struct RequestArgument;
struct FlowObjectVtable {
    void *unknown_slots_0x00[5];
    bool (*is_done)(FlowObject *);
    void *unknown_slots_0x30[2];
    void (*send_request)(FlowObject *, const char16_t *name, RequestArgument *argument, int32_t value);
};
static_assert(offsetof(FlowObjectVtable, is_done) == 0x28 && offsetof(FlowObjectVtable, send_request) == 0x40);
struct FlowObject {
    const FlowObjectVtable *vtable;
};
constexpr uint64_t flow_object_size = 0xf0;
constexpr uint64_t flow_object_alignment = 8;

// The owner embedded at +0xd8 of the step: it keeps the object at its +8 and a byte at its +0x10
// that its set and release calls clear. The wait step uses that byte to send its request once.
struct Owner {
    uint8_t unknown_0x00[0x8];
    FlowObject *object;
    uint8_t request_sent;
};
static_assert(offsetof(Owner, object) == 0x8 && offsetof(Owner, request_sent) == 0x10);

struct TitleFlowStep;
struct TitleFlowStepVtable {
    void *unknown_slots[15];
    // Answers whether the step has the named request pending (meaning inferred from its use).
    bool (*has_request)(TitleFlowStep *, const char16_t *name);
};
static_assert(offsetof(TitleFlowStepVtable, has_request) == 0x78);

struct TitleFlowStep {
    const TitleFlowStepVtable *vtable;
    uint8_t unknown_0x08[0x50];
    int32_t unknown_0x58;
    int32_t state;   // counted on by advance; the finish step leaves it at -1
    uint8_t unknown_0x60[0x78];
    Owner owner;
};
static_assert(offsetof(TitleFlowStep, unknown_0x58) == 0x58 && offsetof(TitleFlowStep, state) == 0x5c);
static_assert(offsetof(TitleFlowStep, owner) == 0xd8);
constexpr int32_t state_finished = -1;

// Counts the step on (+0x5c) and checks the next index against the table (it reports when the
// index runs past it); kept original, 236 bytes.
RT_ORIGINAL(0x01de2ca0, advance, void(TitleFlowStep *));

// The flow object's constructor (kept original, 496 bytes), called with 0 as its second argument.
RT_ORIGINAL(0x01dc1a90, flow_object_construct, void(FlowObject *, int32_t));
constexpr int32_t flow_object_construct_argument = 0;

// The owner's set (releases what it held, takes the new object, clears its byte; 290 bytes) and
// release (releases what it holds, clears its byte; 210 bytes), both kept original. The init step
// passes 7 as the set's second argument; what it selects is not established.
RT_ORIGINAL(0x0244f940, owner_set, void(Owner *, int32_t, FlowObject *));
RT_ORIGINAL(0x0244fc30, owner_release, void(Owner *));
constexpr int32_t init_owner_argument = 7;

// The argument the wait step builds on its stack for the request: the base constructor (37 bytes)
// sets the base vtable, then the step stores the argument's own vtable; the destructor (5 bytes)
// is the base one. Both kept original. The object fits in the 0x60 bytes the original's frame gives it.
struct RequestArgument {
    const void *vtable;
    uint8_t unknown_0x08[0x58];
};
static_assert(sizeof(RequestArgument) == 0x60);
RT_ORIGINAL(0x013e3c10, request_argument_construct, void(RequestArgument *));
RT_ORIGINAL(0x013e3c60, request_argument_destroy, void(RequestArgument *));
RT_GLOBAL(0x057b2090, request_argument_vtable, const uint8_t);

// The request the wait step asks about and sends (UTF-16).
RT_GLOBAL(0x04dc003e, attach_finish_request_name, const char16_t);

// The byte the init step sets to 1 before anything else; what reads it is not established.
RT_GLOBAL(0x0593e8a0, init_started_0x0593e8a0, uint8_t);

}  // namespace menu::title_flow
