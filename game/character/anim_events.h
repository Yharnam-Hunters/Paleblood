// SPDX-License-Identifier: GPL-2.0-or-later
// Character: the animation event object at chr modules +0x30, the behavior graph event ring it
// feeds, and the event gate that suppresses events (ChrIns +0x18). Shared by the character
// functions that throw events or test the gate.
#pragma once

#include <cstddef>
#include <cstdint>

namespace character {

// The event a behavior graph queues (24 bytes).
struct BehaviorEvent {
    int32_t id;
    uint32_t padding;
    void *payload;
    void *sender;
};
static_assert(sizeof(BehaviorEvent) == 0x18 && offsetof(BehaviorEvent, payload) == 0x8 &&
              offsetof(BehaviorEvent, sender) == 0x10);

// A ring of events: written at write_index, which wraps at the capacity.
struct EventRing {
    BehaviorEvent *events;
    int32_t capacity;
    uint8_t unknown_0x0c[0x4];
    int32_t write_index;
    int32_t count;
};
static_assert(offsetof(EventRing, capacity) == 0x8 && offsetof(EventRing, write_index) == 0x10 &&
              offsetof(EventRing, count) == 0x14);

struct BehaviorGraph {
    uint8_t unknown_0x00[0xb8];
    EventRing *event_ring;
};
static_assert(offsetof(BehaviorGraph, event_ring) == 0xb8);

struct Behavior {
    uint8_t unknown_0x00[0x18];
    BehaviorGraph *graph;
};
static_assert(offsetof(Behavior, graph) == 0x18);

// The character's animation events: the behavior they are queued on, and a byte that must be set
// before the character's per-frame updates throw or sync anything.
struct AnimEvents {
    uint8_t unknown_0x000[0x10];
    Behavior *behavior;
    uint8_t unknown_0x018[0x36c];
    uint8_t ready;
};
static_assert(offsetof(AnimEvents, behavior) == 0x10 && offsetof(AnimEvents, ready) == 0x384);

// The character's event gate (ChrIns +0x18 -> +0x30): bit 0 of its flags suppresses the events.
struct EventGate {
    uint8_t unknown_0x00[0x18];
    uint8_t flags;
};
struct EventGateHolder {
    uint8_t unknown_0x00[0x30];
    EventGate *gate;
};
static_assert(offsetof(EventGate, flags) == 0x18 && offsetof(EventGateHolder, gate) == 0x30);
constexpr uint8_t event_gate_suppress = 0x01;

// True when the character has a gate and its suppress bit is set.
inline bool events_suppressed(const EventGateHolder *holder)
{
    const EventGate *gate = holder->gate;
    return gate && (gate->flags & event_gate_suppress);
}

}  // namespace character
